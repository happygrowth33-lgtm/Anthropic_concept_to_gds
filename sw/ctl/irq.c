// irq.c: interrupt handlers. All of them are short, none waits for anything but a register.
#include "ctl.h"
#define HANDLER(name) void name(void) __attribute__((interrupt("machine"))); void name(void)

volatile u32 ticks;
HANDLER(irq_timer) {                            // every 500,000 cycles = 1 ms: wakes whoever watches a time limit
    u32 lo = TIMECMP_LO, next = lo + 500000u;
    if ((i32)(TIME_LO - next) >= 0) next = TIME_LO + 500000u;
    TIMECMP_HI = 0xFFFFFFFFu;
    TIMECMP_LO = next;
    TIMECMP_HI = TIME_HI + (next < TIME_LO);
    ticks++;
}

HANDLER(irq_pins) {
    for (u32 s = 0; s < (SYS_CONF >> 4 & 15); s++) {
        u32 in = PIN_IN(s);
        if (in >> 17 & 1) {                     // READY has fallen: whatever is read from now on is not to be trusted
            box.drops++;
            fail(E_FLASH, s, in);
            step_bad |= 2;
        }
        if ((in >> 2 & 3) >= 2 || (in >> 16 & 1)) {
            box.hot++;
            if (in >> 16 & 1) fail(E_FLASH, s, in);
            DMA(DMA_SHARE) = 0;                 // no copies beside the stream while the stack is hot; the next step tries again
            DMA(DMA_WINDOW + 4 * s) = 0;
            PIN_HEAT(s) = 8;                    // once is enough until the next step looks (care_poll)
        }
        PIN_IN(s) = in & 0x70000u;
    }
}

HANDLER(irq_dma) {
    for (;;) {
        u32 e, d;
        while ((e = DMA(DMA_ERR_PAGE)) >> 31) {
            u32 c = DMA(DMA_ERR_CODE);
            care_error(c >> 16 & 31, e & 0xFFFFFFu, c & 15);
            load_error(c >> 16 & 31, e & 0xFFFFFFu, c & 15);
        }
        if (!((d = DMA(DMA_DONE)) >> 31)) break;
        if (d & 15) {                           // its errors stand in the queue by now
            while ((e = DMA(DMA_ERR_PAGE)) >> 31) {
                u32 c = DMA(DMA_ERR_CODE);
                care_error(c >> 16 & 31, e & 0xFFFFFFu, c & 15);
                load_error(c >> 16 & 31, e & 0xFFFFFFu, c & 15);
            }
        }
        if (d >> 15 & 1) load_done(d >> 16 & 31, d >> 8 & 255, d & 15);
        else care_done(d >> 16 & 31, d >> 8 & 255, d & 15);
    }
}

HANDLER(irq_event) {
    for (u32 n = 0; n < 8 && RX_COUNT; n++) {   // eight at most, then others may have their turn
        play_event(RX(0));
        RX_COUNT = 0;                           // the place goes back to the sender
    }
}

HANDLER(irq_count) { play_count_irq(); }

HANDLER(irq_pkt) {
    u32 e = PKT_ERR;
    PKT_ERR = e;
    fail(E_PKT, 0, e);
    step_bad |= 4;
}

HANDLER(irq_link) { csr_clear(mie, 3u << (16 + F_LINK)); }      // only wakes; flash_poll looks and switches it on again
