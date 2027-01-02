// flash.c: the two base dies: start, registers over the sideband, what their links have counted.
#include "ctl.h"
#define US 500u                                 // cycles of a microsecond
#define VOLT_OK 0x240u                          // always-on register: the host says that the supplies are there
#define LINK_AT 0x300u                          // always-on: the link's end in the base die; [14:12] = 7 and [3:0] = 0: out of its reset, it waits for a partner
#define BUCC 0x00Cu                             // registers of a channel
#define BUCSTS 0x010u                           // [1:0] = 1: it works
#define BUCR 0x014u                             // reset: key [31:8], [1:0] = 1: adapter and link only; the channel goes on with its registers and pages
#define BUCR_LINK 0x48424601u
#define BLKCFG 0x334u
#define CTRL 0x37Cu                             // bit 2: forget the lost pages of the zones that stand in JOBZ
#define JOBZ 0x394u
#define MMIO (1u << 30)

static u32 wait_for(volatile u32 *reg, u32 mask, u32 value, u32 limit) {        // -> 1: it came
    u32 t0 = now();
    while ((*reg & mask) != value) {
        feed();
        if (now() - t0 > limit) return 0;
    }
    return 1;
}

// One access to a register of the base die, 32 bits; -> status, 0 good. Works while the link itself is down.
u32 flash_reg(u32 c, u32 write, u32 addr, u32 value, u32 *out) {
    if (!wait_for(&LINK(c, 0x8004), 1u << 5, 0, 10000 * US)) return 8;
    LINK(c, 0x8008) = value;
    LINK(c, 0x8010) = write << 31 | addr;
    if (!wait_for(&LINK(c, 0x8004), 1u << 5, 0, 10000 * US)) return 8;
    if (out) *out = LINK(c, 0x8008);
    return LINK(c, 0x8004) >> 8 & 7;
}

static u32 bad(u32 what, u32 value) {
    fail(E_FLASH, what, value);
    return E_FLASH;
}

static void own_end(u32 c, u32 runs) { LINK(c, 0x8000) = 1u << 8 | (runs ? 3 : 0); }                    // adapter, link and main band of the PHY: they run, or stand in their reset

// KEEP: a block that is written again answers from the old one until the new one holds the page. Then the channel is switched on, 1 GHz.
static u32 channel_on(u32 c) {
    u32 v, r = E_NONE;
    if ((v = flash_reg(c, 0, MMIO | BLKCFG, 0, &v) ? 9 : flash_reg(c, 1, MMIO | BLKCFG, v | 1, 0))) r = bad(c, v);
    if (flash_reg(c, 0, MMIO | BUCC, 0, &v) || flash_reg(c, 1, MMIO | BUCC, (v & ~0xFF0000u) | 4u << 16 | 1, 0)) r = bad(c, v);
    return r;
}

u32 flash_up(u32 stacks) {
    u32 r = E_NONE, v;
    if (box.orders == OPEN) return bad(~0u, OPEN);
    stacks &= (1u << (SYS_CONF >> 4 & 15)) - 1;
    for (u32 c = 0; c < (DMA(DMA_SIZE) & 255) && c < NCH; c++) if (stacks >> (c >> 4) & 1) own_end(c, 0);       // an end that has lost its partner comes back only through its reset
    for (u32 s = 0; s < 4; s++) if (stacks >> s & 1) PIN_OUT(s) = 4 | s << 8;                       // reference clock on, both resets low
    u32 t0 = now();
    while (now() - t0 < 2 * US) { }
    for (u32 s = 0; s < 4; s++) if (stacks >> s & 1) PIN_OUT(s) = 5 | s << 8;                       // the always-on part and the sideband live
    t0 = now();
    while (now() - t0 < 5 * US) { }
    for (u32 s = 0; s < 4; s++)
        if (stacks >> s & 1) {
            if ((v = flash_reg(16 * s, 1, VOLT_OK, 1, 0))) r = bad(16 * s, v);
            PIN_OUT(s) = 7 | s << 8;                                                                // the channels start
        }
    for (u32 s = 0; s < 4; s++) {
        if (!(stacks >> s & 1) || r) continue;
        if (!wait_for(&PIN_IN(s), 1, 1, 300000 * US)) r = bad(16 * s, PIN_IN(s));                   // READY
        for (u32 c = 16 * s; c < 16 * s + 16 && c < (DMA(DMA_SIZE) & 255); c++) {
            own_end(c, 1);
            if (!wait_for(&LINK(c, 0x8004), 7u << 16, 1u << 16, 100000 * US)) r = bad(c, LINK(c, 0x8004));
            if (channel_on(c)) r = E_FLASH;
        }
    }
    return r;
}

// A link that was lost in use: both ends stand in an error that only their reset ends, and the order counts. The own end goes into its reset and stays there; the base
// die resets its end, the channel behind it goes on; when that end waits for a partner, the own one is let go. In every other order one end meets the other just before
// the reset of that one, and the link is lost again. -> 1: it works.
// Only while nothing is under way on this channel. A reader never asks again for a page that it has lost, and would take the first words of the next order for it. No
// register says whether the readers are empty, and none resets strip and DMA of one channel. So the program goes by what it knows: copies without an answer stand in
// DMA_BUSY, a step that runs or was broken off in box.orders. If there is something, only the reset of the whole die helps.
#define LINK_TRIES 3
static u32 link_again(u32 c) {
    u32 v, t0 = now();
    if (box.orders == OPEN) return 0;
    while (DMA(DMA_BUSY) >> c & 1) {            // what the loss has cut is answered soon
        feed();
        if (now() - t0 > 1000 * US) return 0;
    }
    for (u32 n = 1; n <= LINK_TRIES; n++) {
        box.link_tries++;
        own_end(c, 0);
        u32 refused = flash_reg(c, 1, MMIO | BUCR, BUCR_LINK, 0);                                   // happens shortly after another reset
        t0 = now();
        while (now() - t0 < 5 * US) { }         // before its reset the base die takes up to 400 cycles of its reference clock for the answer
        if (refused) continue;
        do if (flash_reg(c, 0, LINK_AT, 0, &v)) v = 0; while ((v & 0x700F) != 0x7000 && now() - t0 < 20000 * US);           // the commands under way there end first, 5 ms at most
        own_end(c, 1);
        if (!wait_for(&LINK(c, 0x8004), 7u << 16, 1u << 16, 1000 * US)) continue;
        t0 = now();
        do if (flash_reg(c, 0, MMIO | BUCSTS, 0, &v)) v = 0; while ((v & 3) != 1 && now() - t0 < 300000 * US);              // if its commands did not end, the whole channel has started again
        if ((v & 3) != 1 || channel_on(c)) continue;
        box.links++;
        fail(E_FLASH, LINK_FAULT(c), n);
        return 1;
    }
    return 0;
}

// Before anything that orders pages (a table, a step, raw packets, a copy): do the links of these channels work? A page that is ordered while a link stands in its
// reset is taken and forgotten, nobody asks again, and the engine waits for ever without an error. The links are asked themselves, nothing is remembered here:
// so it holds after every way of starting, after a restart of this program and after a reset of a channel. A retrain is waited for, 1 ms at most.
u32 flash_ready(u32 channels) {
    for (u32 c = 0; c < 16 * (SYS_CONF >> 4 & 15) && c < NCH; c++) {
        if (!(channels >> c & 1)) continue;
        u32 v, t0 = now(), n = 0;
        while (((v = LINK(c, 0x8004)) >> 16 & 7) != 1) {
            feed();
            if (v >> 17 & 3 ? n++ == LINK_TRIES || !link_again(c) : now() - t0 > 1000 * US) return bad(c, v);
        }
    }
    return E_NONE;
}
u32 flash_look(void) { return csr_read(mip) >> (16 + F_LINK) & 3 ? flash_ready(~0u) : E_NONE; }         // the line of a stack is high while one of its links is lost, or has something to tell

void flash_lost(u32 c, u32 page, u32 code) {
    u32 was = irq_off();
    box.lost_page[box.lost & 15] = c << 27 | (page & 0xFFFFFFu);
    box.lost++;
    irq_back(was);
    fail(E_FLASH, c << 8 | code, page);
}

// The same page is reported by the engine and by the counters of its link: counted once in a step. A page that moves to its new block while its read is
// repeated at another level comes back as lost although it is healthy (known fault of the base die), so a page of a block that is being written again counts
// only when the repeated step misses it, too.
static struct { u32 page, step; } seen[8];
static u32 n_seen;
void flash_miss(u32 c, u32 page, u32 code) {
    u32 key = c << 27 | (page & 0xFFFFFFu), step = box.step + 1, before = 0, was = irq_off();
    for (u32 i = 0; i < 8; i++)
        if (seen[i].step && seen[i].page == key) {
            before = seen[i].step;
            seen[i].step = step;
            break;
        }
    if (!before) {
        seen[n_seen & 7].page = key;
        seen[n_seen++ & 7].step = step;
    }
    irq_back(was);
    if (before == step) return;
    if (code == 4 && !before && care_moves(c, page >> 15 & 63)) box.doubts++;
    else flash_lost(c, page, code);
}
void flash_good(void) {
    if (n_seen) for (u32 i = n_seen = 0; i < 8; i++) seen[i].step = 0;
}

void flash_poll(void) {
    for (u32 c = 0; c < (DMA(DMA_SIZE) & 255); c++) {
        u32 z = care_zones(c);                  // otherwise the base die gives up a block for losses of its old place
        if (z && (flash_reg(c, 1, MMIO | JOBZ, z, 0) || flash_reg(c, 1, MMIO | CTRL, 4, 0))) fail(E_FLASH, c, z);
        for (u32 k = 0; k < 4; k++) {
            u32 n = LINK(c, 0x4000 + 16 * k);
            if (!n) continue;
            if (n & 0xFFFF) {
                u32 p = LINK(c, 0x4004 + 16 * k);
                if (!care_moves(c, p >> 15 & 63)) {         // the care reads its block itself, the link counts that too; what the experts missed their adapter has told
                    step_bad |= 1;
                    flash_miss(c, (p & 0x3FFFFF) | k << 22, p >> 28);
                }
            }
            if (n >> 16) care_want(c, LINK(c, 0x4008 + 16 * k) >> 15 & 63, 0);
            LINK(c, 0x4000 + 16 * k) = 0;
        }
    }
}
