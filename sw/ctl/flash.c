// flash.c: the two base dies: start, registers over the sideband, what their links have counted.
#include "ctl.h"
#define US 500u                                 // cycles of a microsecond
#define VOLT_OK 0x240u                          // always-on register: the host says that the supplies are there
#define BUCC 0x00Cu                             // registers of a channel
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

u32 flash_up(u32 stacks) {
    u32 r = E_NONE, v;
    stacks &= (1u << (SYS_CONF >> 4 & 15)) - 1;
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
            if (!wait_for(&LINK(c, 0x8004), 7u << 16, 1u << 16, 100000 * US)) r = bad(c, LINK(c, 0x8004));
            // KEEP: a block that is written again answers from the old one until the new one holds the page. Then the channel is switched on, 1 GHz.
            if ((v = flash_reg(c, 0, MMIO | BLKCFG, 0, &v) ? 9 : flash_reg(c, 1, MMIO | BLKCFG, v | 1, 0))) r = bad(c, v);
            if (flash_reg(c, 0, MMIO | BUCC, 0, &v) || flash_reg(c, 1, MMIO | BUCC, (v & ~0xFF0000u) | 4u << 16 | 1, 0)) r = bad(c, v);
        }
    }
    return r;
}

// Before anything that orders pages (a table, raw packets, a copy): do the links of these channels work? A page that is ordered while a link stands in its
// reset is taken and forgotten, nobody asks again, and the engine waits for ever without an error. The links are asked themselves, nothing is remembered here:
// so it holds after every way of starting, after a restart of this program and after a reset of a channel. A retrain is waited for, 1 ms at most; a link
// that was lost in use (bit 17) stays down until both ends are reset (CMD_FLASH_UP), so nobody waits for it.
u32 flash_ready(u32 channels) {
    for (u32 c = 0; c < 16 * (SYS_CONF >> 4 & 15) && c < NCH; c++) {
        if (!(channels >> c & 1)) continue;
        u32 v, t0 = now();
        while (((v = LINK(c, 0x8004)) >> 16 & 7) != 1) {
            feed();
            if (v >> 17 & 1 || now() - t0 > 1000 * US) return bad(c, v);
        }
    }
    return E_NONE;
}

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
