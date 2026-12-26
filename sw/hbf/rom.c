// rom.c: the program that is always there. It starts an image that is good, goes back to the other one if an image does not come up, and without an
// image it serves the host itself.
#include "hbf.h"
#define ROM_VERSION 0x524F0001u                 // "RO", 1
#define TRIES 3                                 // starts that an image has to say that it works

void rom_jump(u32 entry) __attribute__((noreturn));

void rom_fault(u32 cause, u32 pc)
{
    M_SAYS = SAY_TRAP;
    HOST(H_TEL + W_TRAP) = cause;
    HOST(H_TEL + W_TRAP_PC) = pc;
    for (;;) M_IMAGE = AGAIN;
}

void rom_main(void)
{
    u32 fw = M_FW, sts = M_STS;
    if ((sts >> 2 & 3) == 0) for (u32 i = 0; i < 16; i++) HOST(H_TEL + i) = 0;
    M_SAYS = SAY_ROM;                           // the first word: from now on the host sees the others
    if (!(M_CTL & 2) && (fw >> (4 + (fw >> 6 & 1)) & 1)) {      // the image in use is good, says the circuit that took it
        M_SAYS = SAY_SUM;
        if ((sts >> 8 & 15) <= TRIES && image_good()) rom_jump(((const image_t *)RAM_BASE)->entry);
        M_IMAGE = DROP;
        for (;;) M_IMAGE = AGAIN;
    }
    HOST(H_TEL + W_TEST) = bus_test(T_ROM);
    M_ENABLE = C_HOST;
    csr_write(mie, 1u << 16);                   // wakes the core; no handler: mstatus.MIE stays 0
    TIMECMP_HI = 0;
    for (;;) {
        every_round(ROM_VERSION);
        if (M_CAUSE & C_HOST) command(ROM_VERSION, 0);
        else for (u32 t = TIME_LO; TIME_LO - t < 20000 && !(M_CAUSE & C_HOST); ) ;
    }
}
