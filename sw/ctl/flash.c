// flash.c: the two base dies: start, registers over the sideband, what their links have counted.
#include "ctl.h"
#define US 500u                                 // cycles of a microsecond
#define VOLT_OK 0x240u                          // always-on register: the host says that the supplies are there
#define BUCC 0x00Cu                             // registers of a channel
#define BLKCFG 0x334u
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

void flash_lost(u32 c, u32 page, u32 code) {
    u32 was = irq_off();
    box.lost_page[box.lost & 15] = c << 27 | (page & 0xFFFFFFu);
    box.lost++;
    irq_back(was);
    fail(E_FLASH, c << 8 | code, page);
}

void flash_poll(void) {
    for (u32 c = 0; c < (DMA(DMA_SIZE) & 255); c++)
        for (u32 k = 0; k < 4; k++) {
            u32 n = LINK(c, 0x4000 + 16 * k);
            if (!n) continue;
            if (n & 0xFFFF) {
                u32 p = LINK(c, 0x4004 + 16 * k);
                step_bad |= 1;
                flash_lost(c, (p & 0x3FFFFF) | k << 22, p >> 28);
            }
            if (n >> 16) care_want(c, LINK(c, 0x4008 + 16 * k) >> 15 & 63);
            LINK(c, 0x4000 + 16 * k) = 0;
        }
}
