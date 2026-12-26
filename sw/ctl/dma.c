// dma.c: copy commands to the DMA of the flash channels (dma_regs).
#include "ctl.h"
volatile u32 dma_ok;                            // the registers of the DMA answer
void dma_init(void) {                           // before the first use, and again for every command: what was silent may be back
    dma_ok = 1;
    DMA(DMA_IRQ) = 3;                           // answers and errors; what LOST says is looked up with the answer of the command
    csr_set(mie, 1u << (16 + F_DMA));
}

u32 dma_give(u32 channels, u32 page, u32 word, u32 count, u32 flags, u32 tag) {
    u32 was = irq_off(), can = DMA(DMA_GO) & channels;
    if (can) {
        DMA(DMA_PAGE) = page | flags;
        DMA(DMA_WORD) = word;
        DMA(DMA_TAG) = count | tag << 16;
        DMA(DMA_GO) = can;
    }
    irq_back(was);
    return channels & ~can;
}

// Word `word` of port `port` of a half: address in the window, if WINDOW shows the 2 GiB in which the word lies (word >> 19). The port comes from the number
// of the 4 KiB block by a sum over GF(16) (soc.md 6.1); its lowest four bits are free here, so they are chosen such that the wanted port comes out.
u32 hbm_at(u32 port, u32 word) {
    u32 b = word >> 4, p = 0;
    for (int i = 5; i >= 0; i--) p = ((p << 1) ^ (p >> 3 & 1 ? 0x13 : 0) ^ (b >> 4 * i)) & 15;
    p = (p << 1 ^ (p >> 3 & 1 ? 0x13 : 0)) & 15;
    b = b << 4 | (p ^ port);
    return WINDOW | (b << 12 | (word & 15) << 8);
}
