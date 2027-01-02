// load.c: long copies while nothing else runs: a model from HBM to the flash, pinned experts from the flash to HBM. The list stands in HBM, 16 bytes a copy:
//   w0 channel 0+5, flags as in DMA_PAGE 24+3 (24 HBM -> flash, 25 list);  w1 page 0+22, lane 22+2;  w2 word 0+25;  w3 pages 0+16
// One copy at a time per channel, in the order of the list, so the pages of a block arrive in their order; who wants all channels at work mixes them in the list.
// A superblock takes more than one copy, and the base die takes its pages only in their order, a second time only in another block, from page 0 on. So when a copy to the
// flash fails, whatever the reason, the channel goes back to the copy that began at page 0 of this superblock, and all copies from there on are done again.
#include "ctl.h"
#define PORT_WORDS 18874368u                    // 4.5 GB
#define LOAD_TRIES 3                            // for each superblock, for each copy to HBM
#define LOAD_LIMIT 1500000000u                  // 3 s for one copy: 65,535 pages take 1.2 s to program
static struct {
    u32 w[4], t0;
    u32 at, from, last;                         // numbers in the list: the copy under way; the one that began the superblock; the last one that was taken from the list
    u8 busy, tries;
    volatile u8 state, cut;                     // 1 under way, 2 good, 3 failed; its link went away
} slot[NCH];
static u32 bad, list;

static void give(u32 c, u32 i) {
    for (int k = 0; k < 4; k++) slot[c].w[k] = R32(list + 16 * i + 4 * k);
    slot[c].at = i;
    slot[c].cut = 0;
    slot[c].state = 1;
    slot[c].t0 = now();
    if (dma_give(1u << c, slot[c].w[1], slot[c].w[2], slot[c].w[3] & 0xFFFF, slot[c].w[0] & (DMA_WRITE | DMA_LIST), 0x80)) slot[c].state = 3;
}
static u32 look(u32 c) {                        // -> 1: the channel is free
    if (!slot[c].busy) return 1;
    if (slot[c].state == 1 && now() - slot[c].t0 < LOAD_LIMIT) return 0;
    if (slot[c].state == 2 && slot[c].at != slot[c].last) {     // a superblock is being written again: the next copy of this channel
        u32 i = slot[c].at + 1;
        while ((R32(list + 16 * i) & 31) != c) i++;
        give(c, i);
        return 0;
    }
    if (slot[c].state != 2) {
        if (slot[c].state == 3 && ++slot[c].tries < LOAD_TRIES && !flash_ready(1u << c)) {       // a lost link is brought back there
            give(c, slot[c].from);
            return 0;
        }
        fail(E_DMA, slot[c].cut ? LINK_FAULT(c) : c, slot[c].w[1]);
        bad++;
    }
    slot[c].busy = 0;
    return 1;
}
static void rest(void) {
    u32 was = irq_off();
    if (!(DMA(DMA_STATE) & 3)) wfi();
    irq_back(was);
    feed();
}
void load_done(u32 c, u32 tag, u32 err) { slot[c & (NCH - 1)].state = tag & 0x80 && !err ? 2 : 3; }
void load_error(u32 c, u32 page, u32 code) {    // lost is what does not come at the last try either
    if (code == DMA_CUT) slot[c & (NCH - 1)].cut = 1;
    if (slot[c & (NCH - 1)].busy && !(slot[c & (NCH - 1)].w[0] & DMA_WRITE) && code == 4 && slot[c & (NCH - 1)].tries == LOAD_TRIES - 1) flash_lost(c, page, code);
}

u32 load(u32 at, u32 n) {
    u32 r = E_NONE;
    bad = 0;
    list = at;
    for (u32 c = 0; c < NCH; c++) slot[c].from = ~0u;
    dma_init();
    DMA(DMA_SHARE) = 255;                       // nobody else reads
    DMA(DMA_LO) = 0;
    DMA(DMA_HI) = PORT_WORDS;
    for (u32 i = 0; i < n; i++) {
        u32 c = R32(at + 16 * i) & 31, inside = R32(at + 16 * i + 4) & 0xC07FFF;                // page and plane inside the superblock, 0: a new one begins
        while (!look(c)) rest();
        if ((r = flash_ready(1u << c))) break;
        if (!inside || slot[c].from == ~0u || (R32(at + 16 * i) & (DMA_WRITE | DMA_LIST)) != DMA_WRITE) {
            slot[c].from = i;
            slot[c].tries = 0;
        }
        slot[c].last = i;
        slot[c].busy = 1;
        give(c, i);
    }
    for (u32 c = 0; c < NCH; c++) while (!look(c)) rest();
    DMA(DMA_SHARE) = 0;
    return r ? r : bad ? E_DMA : E_NONE;
}
