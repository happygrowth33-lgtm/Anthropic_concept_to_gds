// rom_wild: the ROM of the die tests, a program that has gone wild from its first instruction on. The watchdog bites it all the time, also in the middle
// of accesses.
#define WILD_FEED 0
    .section .text.start, "ax"
    .option norvc
    .globl _start
vectors:
    .rept 31
    j wild_trap
    .endr
    j .                             // the watchdog's first bite: wait for the second
_start:
    la t0, vectors
    csrw mtvec, t0
    csrsi 0x744, 8
#include "wild.inc"
